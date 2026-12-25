"""The owner's own MCP servers (Roblox Studio, Blender, ...), handed to the Lead and workers.

Only what the owner added with `claude mcp add` counts. A repo's .mcp.json is never read: anyone
who can write to a repo could otherwise start a program on this computer."""
import json, os
from pathlib import Path

from . import appstate
from .util import read_json, write_json


def settings():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()) / ".claude.json"


def servers(cwd="."):
    """User-wide servers, then ones the owner added for this folder."""
    try:
        saved = json.loads(settings().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    here = Path(cwd).resolve()
    found = dict(saved.get("mcpServers") or {})
    for path, project in (saved.get("projects") or {}).items():
        if Path(path) == here:
            found.update(project.get("mcpServers") or {})
    return found


def on():
    return read_json(appstate.home() / "mcp.json", {}).get("on", True)


def switch(value):
    appstate.home().mkdir(parents=True, exist_ok=True)
    write_json(appstate.home() / "mcp.json", {"on": value})


def arguments(cwd):
    """(extra CLI arguments, tool names to allow). Server keys stay in a file, off the command line."""
    found = servers(cwd) if on() else {}
    if not found:
        return [], []
    appstate.home().mkdir(parents=True, exist_ok=True)
    target = appstate.home() / "mcp-servers.json"
    write_json(target, {"mcpServers": found})
    return ["--mcp-config", str(target)], [f"mcp__{name}" for name in found]
