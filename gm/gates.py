"""Pass gates: commands the owner chose that a worker's files must get through (lint, build, tests).

They are kept in the owner's app folder, not the repo, so a candidate cannot rewrite them."""
import subprocess, tempfile
from pathlib import Path

from . import appstate
from .util import export_tree, read_json, write_json

PRESETS = {"roblox": ["selene src", "stylua --check src", "rojo build -o gate-build.rbxlx"]}


def _file():
    return appstate.home() / "gates.json"


def commands(repo):
    return read_json(_file(), {}).get(str(Path(repo).resolve()), [])


def save(repo, cmds):
    every = read_json(_file(), {})
    every[str(Path(repo).resolve())] = list(cmds)
    appstate.home().mkdir(parents=True, exist_ok=True)
    write_json(_file(), every)


def check(repo, commit, timeout=900):
    """Run every gate on a clean copy of the commit. Returns what failed; empty means passed.
    A missing tool or a timeout is a failure, never a pass."""
    failed = []
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "src"
        export_tree(repo, commit, tree)
        for cmd in commands(repo):
            try:
                r = subprocess.run(cmd, shell=True, cwd=tree, capture_output=True, text=True,
                                   errors="replace", timeout=timeout)
                if r.returncode:
                    failed.append(f"{cmd}: exit {r.returncode}\n{(r.stdout + r.stderr)[-800:]}")
            except subprocess.TimeoutExpired:
                failed.append(f"{cmd}: timed out")
    return failed
