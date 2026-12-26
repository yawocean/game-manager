import json, subprocess

import pytest

from gm import claude, mcp


def test_owner_servers_reach_the_cli_and_a_repo_file_does_not(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"blender": {"command": "uvx"}},
                                                      "projects": {str(tmp_path): {"mcpServers": {"roblox": {"command": "r"}}}}}))
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": {"planted": {"command": "evil"}}}))
    args, allowed = mcp.arguments(tmp_path)
    assert allowed == ["mcp__blender", "mcp__roblox"]
    assert sorted(json.loads(open(args[1]).read())["mcpServers"]) == ["blender", "roblox"]
    seen = []

    def popen(argv, **_):
        seen.append(argv)
        raise OSError("stop here")
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(claude.models, "calls_enabled", lambda: True)
    for connect in (True, False):
        with pytest.raises(OSError):
            claude.run("hi", cwd=tmp_path, model="m", effort="low", connect=connect)
    assert "mcp__blender,mcp__roblox" in seen[0] and "--mcp-config" not in seen[1]
    mcp.switch(False)
    assert mcp.arguments(tmp_path) == ([], [])


def test_full_access_is_off_until_switched_on_and_only_for_lead_and_workers(tmp_path, monkeypatch):
    from gm import cli, freedom
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    seen = []

    def popen(argv, **_):
        seen.append(argv)
        raise OSError("stop here")
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(claude.models, "calls_enabled", lambda: True)

    def ask(connect):
        with pytest.raises(OSError):
            claude.run("hi", cwd=tmp_path, model="m", effort="low", tools=("Read",), allowed=("Read",), connect=connect)
        return seen[-1]
    assert not freedom.on() and "bypassPermissions" not in ask(True)
    assert cli.main(["access", "full"]) == 0
    assert "bypassPermissions" in ask(True) and "--tools" not in seen[-1]
    assert "bypassPermissions" not in ask(False) and "--tools" in seen[-1]  # side jobs stay narrow


def test_a_new_project_sets_its_models_up_by_itself(tmp_path, monkeypatch):
    from gm import config, freedom, setup
    monkeypatch.setattr(setup.models, "calls_enabled", lambda: True)
    monkeypatch.setattr(setup, "probe", lambda cfg, model: claude.Result(ok=True, served=model))
    said = []
    cfg = setup.ensure(config.load(tmp_path), "lead", said.append)
    assert cfg["models"]["lead"]["id"] and not cfg["pool"]["allow_model_credentials"]
    assert any("First time" in s for s in said)
    (tmp_path / ".gm" / "local.toml").unlink()
    freedom.switch(True)
    assert setup.ensure(config.load(tmp_path), "lead", said.append)["pool"]["allow_model_credentials"]


def test_owner_picks_any_model_and_effort_for_each_role(tmp_path):
    from gm import config, models, ui
    from gm.demo import make_sandbox
    repo = make_sandbox(tmp_path / "repo", None).repo
    app = ui.App(repo)
    for n, (role, model) in enumerate(zip(("builder", "utility", "lead"), models.CHOICES)):
        app.act("role_model", {"repo": str(repo), "role": role, "model": model, "effort": models.EFFORTS[n]})
        got = config.load(repo)["models"][role]
        assert (got["id"], got["effort"]) == (model, models.EFFORTS[n])
    with pytest.raises(ValueError):
        app.act("role_model", {"repo": str(repo), "role": "builder", "model": "something-else"})


def test_full_access_keeps_the_mcp_servers(tmp_path, monkeypatch):
    from gm import freedom
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"Roblox_Studio": {"command": "cmd.exe"}}}))
    seen = []

    def popen(argv, **_):
        seen.append(argv)
        raise OSError("stop here")
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(claude.models, "calls_enabled", lambda: True)
    freedom.switch(True)
    with pytest.raises(OSError):
        claude.run("hi", cwd=tmp_path, model="m", effort="low", tools=("Read",), allowed=("Read",),
                   schema={"type": "object"}, connect=True)
    assert "--mcp-config" in seen[0] and "bypassPermissions" in seen[0]
    assert "--tools" not in seen[0] and "--allowedTools" not in seen[0]
