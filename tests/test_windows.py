"""The Windows process-tree code runs on any OS through psutil, so it is tested everywhere."""
import subprocess, sys, time

import pytest

from gm import osproc

psutil = pytest.importorskip("psutil")

# a Windows venv python.exe is a launcher that adds a process of its own, so start the real one
PYTHON = getattr(sys, "_base_executable", sys.executable)
PARENT = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); time.sleep(60)"


def test_tree_covers_grandchildren_and_kill_leaves_none():
    p = subprocess.Popen([PYTHON, "-c", PARENT], **osproc.new_group())
    for _ in range(100):
        if len(osproc.tree_stats(p.pid)[0]) == 2:
            break
        time.sleep(0.05)
    pids = osproc.tree_stats(p.pid)[0]
    assert len(pids) == 2
    osproc.signal_tree(p.pid, "suspend")
    time.sleep(0.1)
    assert psutil.Process(p.pid).status() == psutil.STATUS_STOPPED
    osproc.signal_tree(p.pid, "resume")
    osproc.signal_tree(p.pid, "kill")
    p.wait()
    time.sleep(0.2)
    assert osproc.tree_stats(p.pid)[0] == []
    assert not any(psutil.pid_exists(i) and psutil.Process(i).status() != psutil.STATUS_ZOMBIE for i in pids)


def test_init_without_git_identity(tmp_path, monkeypatch):
    """A fresh PC has no user.name/email; init must still commit its scaffold."""
    from gm import setup
    from gm.util import git
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tuseConfigOnly = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL"):
        monkeypatch.delenv(name, raising=False)
    repo = tmp_path / "game"
    setup.init(repo)
    assert git(repo, "log", "-1", "--format=%an <%ae>") == "Yak <yak@localhost>"


def test_init_finishes_a_scaffold_that_never_got_committed(tmp_path):
    from gm import setup
    from gm.util import git
    repo = tmp_path / "game"
    setup.init(repo)
    git(repo, "update-ref", "-d", "HEAD")
    setup.init(repo)
    assert "gm.toml" in git(repo, "ls-tree", "-r", "--name-only", "HEAD").splitlines()


def test_native_claude_is_found_when_not_on_path(tmp_path, monkeypatch):
    from pathlib import Path
    from gm import claude
    exe = tmp_path / ".local" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    monkeypatch.delenv("GM_CLAUDE_BIN", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(osproc, "WINDOWS", True)
    monkeypatch.setattr(claude.shutil, "which",
                        lambda name: r"C:\npm\claude.cmd" if name == "claude" else None)
    assert claude.binary() == str(exe)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows install locations")
def test_app_window_browser_is_found_off_path(tmp_path, monkeypatch):
    from gm import ui
    exe = tmp_path / "Google" / "Chrome" / "Application" / "chrome.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    monkeypatch.setenv("PATH", "")
    for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path))
    assert ui.app_browser() == str(exe)
