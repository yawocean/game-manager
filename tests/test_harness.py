"""Harness end to end against a FAKE claude CLI: real dispatch, real Blender, no model."""
import json, os, stat, sys

import pytest

from conftest import needs_blender
from gm import claude, config, harness, improve, setup

FAKE = r'''#!%(python)s
import json, os, subprocess, sys
a = sys.argv[1:]; prompt = sys.stdin.read()
model = a[a.index("--model") + 1]
assert "ANTHROPIC_API_KEY" not in os.environ
served = os.environ.get("FAKE_SERVES", model)
print(json.dumps({"type": "system", "subtype": "init", "model": served, "session_id": "s1"}))
data = None
if "--json-schema" in a:
    data = {"reply": "plan ready", "job": "crate", "recipe": "export_prop", "tasks": [
        {"id": "asset", "brief": "make crate", "role": "builder", "deps": [],
         "owned_paths": ["assets/"], "artifacts": ["assets/crate.blend"],
         "criteria": ["checks pass"], "if_blocked": "report"}]}
else:
    cmd = prompt.split("Run Blender headless as:\n")[1].split("\n")[0]
    argv = cmd.split(" ")
    argv = argv[:argv.index("your_script.py")] + [%(gen)r, "--", "assets/crate.blend"]
    subprocess.run(argv, check=True, capture_output=True)
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "done",
                  "structured_output": data, "session_id": "s1", "usage": {"input_tokens": 5}}))
'''


def windows_exe(script):
    """Windows cannot run a #! script: wrap it in the launcher pip uses for console scripts."""
    import io, zipfile
    from pip._vendor.distlib.scripts import ScriptMaker
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("__main__.py", script.read_text())
    exe = script.with_suffix(".exe")
    launcher = ScriptMaker(None, str(script.parent))._get_launcher("t")
    exe.write_bytes(launcher + f'#!"{sys.executable}"\r\n'.encode() + body.getvalue())
    return exe


@pytest.fixture
def fake(tmp_path, monkeypatch):
    path = tmp_path / "claude"
    gen = str(config.TOOL_ROOT / "gm/blender/bl_assets.py")
    path.write_text(FAKE % {"python": sys.executable, "gen": gen})
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    if os.name == "nt":
        path = windows_exe(path)
    monkeypatch.setenv("GM_CLAUDE_BIN", str(path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-reach-cli")
    return path


def test_init_never_overwrites(tmp_path):
    (tmp_path / "gm.toml").write_text((config.TOOL_ROOT / "gm.toml").read_text() + "# mine\n")
    setup.init(tmp_path)
    assert (tmp_path / "gm.toml").read_text().endswith("# mine\n")
    assert setup.init(tmp_path) == []


def test_no_model_substitution(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_SERVES", "something-else")
    r = claude.run("x", cwd=tmp_path, model="wanted", effort="low")
    assert not r.ok and "not substituting" in r.error


@needs_blender
def test_chat_plan_dispatch_prove_merge(fake, tmp_path):
    repo = tmp_path / "game"
    setup.init(repo)
    said = []
    setup.setup(config.load(repo), ask=lambda q: "y", say=said.append)
    h = harness.Harness(repo, ask=lambda q: "y", say=said.append)
    assert h.turn("make a crate") == "merged", "\n".join(map(str, said))
    assert (repo / "assets/crate.blend").is_file()
    assert claude.usage(h.cfg.state)["builder"]["calls"] == 1
    assert not improve.open_incidents(h.cfg)


@needs_blender
def test_workers_refused_without_consent(fake, tmp_path):
    repo = tmp_path / "game"
    setup.init(repo)
    setup.setup(config.load(repo), ask=lambda q: "n", say=lambda *_: None)
    h = harness.Harness(repo, ask=lambda q: "y", say=lambda *_: None)
    with pytest.raises(RuntimeError, match="gm setup"):
        h.turn("make a crate")


def test_model_worker_keeps_login_not_secrets(tmp_path, monkeypatch):
    """Real run failed 'Not logged in': the scrubbed env dropped what the CLI needs."""
    from gm import contracts, pool, worktrees
    repo = tmp_path / "game"
    setup.init(repo)
    cfg = config.load(repo)
    for name in ("CLAUDE_SESSION_INGRESS_TOKEN_FILE", "USER", "ANTHROPIC_API_KEY", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "x")
    task = contracts.Task(id="a", brief="b", owned_paths=("assets/",), artifacts=("assets/x",),
                          criteria=("c",), if_blocked="s", command=("{python}", "-m", "gm.worker"))
    env = pool.Guest(cfg, "j", task, worktrees.pin_base(repo)).env()
    assert {"CLAUDE_SESSION_INGRESS_TOKEN_FILE", "USER"} <= env.keys()
    assert not {"ANTHROPIC_API_KEY", "AWS_SECRET_ACCESS_KEY"} & env.keys()
