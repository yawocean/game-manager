import subprocess

import pytest

from gm import checks, contracts, models, pool, scheduler, worktrees
from gm.util import git


def task(**kw):
    base = {"id": "a", "brief": "b", "owned_paths": ["assets/"], "artifacts": ["assets/x"],
            "criteria": ["c"], "if_blocked": "stop"}
    return {**base, **kw}


def test_two_writers_of_one_asset_refused():
    with pytest.raises(ValueError, match="one writer"):
        contracts.load_plan({"tasks": [task(), task(id="b", owned_paths=["assets/x.blend"],
                                                 artifacts=["assets/x.blend"])]})


def test_cycle_and_missing_criteria_refused():
    with pytest.raises(ValueError, match="cycle"):
        contracts.load_plan({"tasks": [task(deps=["a"])]})
    with pytest.raises(ValueError, match="criteria"):
        contracts.load_plan({"tasks": [task(criteria=[])]})


def test_models_never_substituted():
    catalog = [{"id": "x-new", "display_name": "Claude Sonnet 9"}]
    out = models.resolve({"lead": {"label": "Sonnet 5.5", "effort": "low"}}, catalog)["lead"]
    assert not out["available"] and out["id"] is None


def sched(tmp_path, now, vram=0):
    return scheduler.Scheduler(tmp_path, {"cpu": 4, "ram_mb": 4000, "vram_mb": vram, "vm_slots": 2},
                               clock=lambda: now[0], probe=lambda pg: ([pg], 0))


def test_fifo_gpu_refusal_pause_stall(tmp_path):
    now = [0.0]
    s = sched(tmp_path, now)
    with pytest.raises(ValueError, match="GPU"):
        s.submit("g", {"vram_mb": 1})
    s.submit("a", {"cpu": 3})
    s.submit("big", {"cpu": 4})
    s.submit("small", {"cpu": 1})
    assert [s.state_of(j) for j in ("a", "big", "small")] == ["granted", "queued", "queued"]
    s.started("a", 999999)
    assert s.exited("a") is False and s.state_of("a") == "running"  # children alive: keep hold
    now[0] = 5000
    assert ("stalled", "a") in s.tick() and s.state_of("a") == "running"  # flagged, not killed


def test_paused_admits_nothing(tmp_path):
    s = sched(tmp_path, [0.0])
    s.pause_all()
    s.submit("a", {"cpu": 1})
    assert s.state_of("a") == "queued"
    s.pause_all(False)
    assert s.state_of("a") == "granted"


@pytest.mark.parametrize("escape", ["gm.toml", "game/manifest.json"])
def test_broker_rejects_out_of_scope(sandbox, escape):
    t = contracts.load_plan({"tasks": [task()]})[0]
    g = pool.Guest(sandbox, "j", t, worktrees.pin_base(sandbox.repo))
    assert not (g.src / ".git").exists()
    (g.src / "assets/x").write_text("ok")
    (g.src / escape).write_text("tampered")
    with pytest.raises(PermissionError):
        pool.broker_import(sandbox, "j", g)


def test_broker_rejects_symlink(sandbox):
    t = contracts.load_plan({"tasks": [task()]})[0]
    g = pool.Guest(sandbox, "j", t, worktrees.pin_base(sandbox.repo))
    (g.src / "assets/x").symlink_to("/etc/passwd")
    with pytest.raises(PermissionError):
        pool.broker_import(sandbox, "j", g)


def test_dirty_worktree_kept(sandbox):
    _, wt = worktrees.add(sandbox, "j", "w", worktrees.pin_base(sandbox.repo))
    (wt / "wip.txt").write_text("unsaved")
    assert worktrees.remove_if_clean(sandbox, wt) is False and (wt / "wip.txt").exists()


def test_required_unknown_check_is_inconclusive():
    res = [{"required": True, "status": checks.INCONCLUSIVE}]
    assert checks.verdict(res) == checks.INCONCLUSIVE and checks.verdict([]) == checks.INCONCLUSIVE


def test_artifact_outside_owned_paths_refused():
    """Real run: Lead listed the engine's crate.glb as a worker artifact; the job could never pass."""
    with pytest.raises(ValueError, match="outside owned_paths"):
        contracts.load_plan({"tasks": [task(artifacts=["assets/x", "crate.glb"])]})


def test_ps_fallback_sees_process_group():
    p = subprocess.Popen(["sleep", "30"], start_new_session=True)
    try:
        assert scheduler.group_stats_ps(p.pid)[0] == [p.pid]
    finally:
        p.kill()
        p.wait()
    assert scheduler.group_stats_ps(p.pid)[0] == []
