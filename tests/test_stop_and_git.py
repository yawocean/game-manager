import threading

from gm.appstate import RepoLock
from gm.harness import Harness
from gm.util import git
from gm import setup


def test_stop_before_workers_start_is_honoured(tmp_path, monkeypatch):
    setup.init(tmp_path / "game")
    h = Harness(tmp_path / "game", say=lambda t: None)
    h.auto = True
    h.lock = RepoLock(threading.Lock(), lambda: True)
    monkeypatch.setattr(h, "lead", lambda m: {"reply": "ok", "job": "j", "recipe": "export_prop", "tasks": [1]})
    monkeypatch.setattr(h, "tasks", lambda a: [])
    monkeypatch.setattr(h, "execute", lambda *a: (_ for _ in ()).throw(AssertionError("workers started")))
    assert h.turn("go") is None


def test_git_output_that_is_not_utf8(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_bytes(b"caf\xe9\n")
    git(tmp_path, "add", "a.txt")
    assert "caf" in git(tmp_path, "diff", "--cached")
