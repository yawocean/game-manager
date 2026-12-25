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
