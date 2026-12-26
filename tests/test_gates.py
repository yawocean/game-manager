import sys

import pytest

from gm import cli, gates
from gm.util import git


def test_gates_run_on_the_committed_files_and_anything_wrong_blocks(tmp_path):
    repo = tmp_path / "game"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("good")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")
    (repo / "a.txt").write_text("edited but not committed")
    look = f'"{sys.executable}" -c "import sys; sys.exit(open(\'a.txt\').read() != \'good\')"'
    assert cli.main(["--repo", str(repo), "gate", "add", look]) == 0
    assert gates.commands(repo) == [look] and gates.check(repo, "HEAD") == []
    gates.save(repo, [look, "no-such-tool-here"])
    assert len(gates.check(repo, "HEAD")) == 1
    cli.main(["--repo", str(repo), "gate", "clear"])
    assert gates.commands(repo) == []


def test_code_work_reaches_the_project_only_when_the_owner_says_and_never_over_edits(tmp_path):
    from gm.demo import make_sandbox
    from gm.harness import Harness
    repo = make_sandbox(tmp_path / "repo", None).repo
    (repo / "recipes").mkdir(exist_ok=True)
    (repo / "recipes" / "export_prop.json").write_text("{}")
    answers = ["n", "y", "y"]
    h = Harness(repo, ask=lambda q: answers.pop(0), say=lambda t: None)
    assert {"researcher", "fixer"} <= set(h.cfg["models"])
    h.game = "pony"
    assert h.tasks({"job": "j", "recipe": "export_prop", "tasks": [
        {"id": "a", "brief": "b", "owned_paths": ["src/"], "artifacts": ["src/x.lua"], "criteria": ["c"],
         "if_blocked": "stop", "role": "fixer"}]})
    start = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "work")
    (repo / "x.lua").write_text("new")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "work")
    cand = {"target_sha": start, "candidate": git(repo, "rev-parse", "HEAD")}
    git(repo, "checkout", "-q", "main")
    assert h.offer(cand, True) == "eligible" and not (repo / "x.lua").exists()
    (repo / "x.lua").write_text("mine, not committed")
    assert h.offer(cand, True) == "refused" and (repo / "x.lua").read_text() == "mine, not committed"
    (repo / "x.lua").unlink()
    assert h.offer(cand, True) == "merged" and (repo / "x.lua").read_text() == "new"


def test_full_access_commits_and_merges_without_asking(tmp_path):
    from gm import freedom
    from gm.demo import make_sandbox
    from gm.harness import Harness
    repo = make_sandbox(tmp_path / "repo", None).repo
    h = Harness(repo, ask=lambda q: pytest.fail(f"asked: {q}"), say=lambda t: None)
    (repo / "mine.lua").write_text("uncommitted")
    h.commit("off")  # limited access touches nothing
    assert git(repo, "status", "--porcelain")
    freedom.switch(True)
    h.commit("my work")
    assert not git(repo, "status", "--porcelain")
    start = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "work")
    (repo / "x.lua").write_text("new")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "work")
    cand = {"target_sha": start, "candidate": git(repo, "rev-parse", "HEAD")}
    git(repo, "checkout", "-q", "main")
    assert h.offer(cand, True) == "merged" and (repo / "x.lua").read_text() == "new"


def test_workers_stay_allowed_and_only_one_yak_runs():
    from types import SimpleNamespace
    from gm import freedom, single
    assert freedom.workers() and not freedom.on()
    freedom.switch(False)
    assert not freedom.workers()
    taken = set()

    class Kernel:
        def CreateMutexW(self, _, __, name):
            self.again = name in taken
            taken.add(name)
            return 1

        def GetLastError(self):
            return 183 if self.again else 0
    k = Kernel()
    assert single.claim("app", k) and not single.claim("app", k)


def test_the_lead_keeps_answering_while_workers_run(tmp_path, monkeypatch):
    import threading
    from gm import freedom
    from gm.demo import make_sandbox
    from gm.harness import Harness
    repo = make_sandbox(tmp_path / "repo", None).repo
    (repo / "recipes").mkdir(exist_ok=True)
    (repo / "recipes" / "export_prop.json").write_text("{}")
    freedom.switch(True)
    said, release = [], threading.Event()
    h = Harness(repo, ask=lambda q: pytest.fail(q), say=said.append)
    h.background = True
    plan = {"reply": "on it", "job": "j", "recipe": "export_prop", "tasks": [
        {"id": "docs", "brief": "Write it down.\n\ntechnical", "role": "researcher", "owned_paths": ["notes/"],
         "artifacts": ["notes/a.md"], "criteria": ["c"], "if_blocked": "stop"}]}
    monkeypatch.setattr(h, "lead", lambda message: plan)
    monkeypatch.setattr(h, "execute", lambda *a: release.wait(20) and "merged")
    monkeypatch.setattr(h, "record", lambda *a: None)
    assert h.turn("document it") == "started" and h.running()
    release.set()
    h.crews[0].join(20)
    assert not h.running() and any(s.startswith("Done with docs: merged.") for s in said)


def test_a_failed_auto_commit_does_not_stop_the_request(tmp_path, monkeypatch):
    from gm import freedom, harness
    from gm.demo import make_sandbox
    repo = make_sandbox(tmp_path / "repo", None).repo
    freedom.switch(True)
    said = []
    h = harness.Harness(repo, say=said.append)

    def broken(at, *args, **kw):
        if args[0] == "add":
            raise RuntimeError("fatal: cannot add")
        return git(at, *args, **kw)
    (repo / "new.txt").write_text("x")
    monkeypatch.setattr(harness, "git", broken)
    h.commit("x")
    assert any("could not save a commit" in s for s in said)


def test_worker_notes_show_up_in_this_sessions_brain_graph(tmp_path):
    from types import SimpleNamespace
    from gm import brain, setup
    repo = tmp_path / "game"
    setup.init(repo)
    brain.create(repo, "Pony")
    (repo / "notes").mkdir()
    (repo / "notes" / "docs.md").write_text("# How riding works\nSeats and speed.")
    task = SimpleNamespace(id="docs", brief="write it down", artifacts=("notes/docs.md",))
    with brain.use("pony"):
        brain.record_job(repo, "j-1", "export_prop", [task], "merged")
        found = brain.graph(repo)
    assert {n["title"] for n in found["nodes"]} >= {"How riding works", "Job j-1"} and found["edges"]
    assert "Job j-1" not in {n["title"] for n in brain.graph(repo)["nodes"]}  # not the main brain


def test_workers_cope_with_accents_line_endings_and_nested_git_folders(tmp_path):
    from gm import config, pool, setup
    from gm.contracts import Task
    repo = tmp_path / "game"
    setup.init(repo)
    (repo / ".gitattributes").write_bytes(b"*.lua text eol=crlf\n")
    (repo / "é.lua").write_bytes(b"a\nb\n")
    inner = repo / "inner"
    inner.mkdir()
    for args in (("init", "-q"), ("config", "user.email", "t@t"), ("config", "user.name", "t"), ("commit", "-qm", "i", "--allow-empty")):
        git(inner, *args)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "odd files")
    task = Task(id="a", brief="b", owned_paths=("src/",), artifacts=("src/x",), criteria=("c",), if_blocked="stop")
    guest = pool.Guest(config.load(repo), "j", task, git(repo, "rev-parse", "HEAD"))
    assert guest.changes() == ([], [])


def test_do_runs_one_claude_straight_in_the_project(tmp_path, monkeypatch):
    from gm import claude, freedom, harness
    from gm.demo import make_sandbox
    repo = make_sandbox(tmp_path / "repo", None).repo
    said, asked = [], []
    h = harness.Harness(repo, say=said.append)
    h.handle("/do fix the saddle")
    assert any("full access" in s for s in said)
    freedom.switch(True)
    monkeypatch.setattr(h, "model", lambda role: ("m", "low"))
    monkeypatch.setattr(claude, "run", lambda task, **kw: asked.append((task, kw["connect"], kw["cwd"])) or claude.Result(ok=True, text="Fixed.", session_id="s"))
    h.handle("/do fix the saddle")
    assert asked == [("fix the saddle", True, h.cfg.repo)] and said[-1] == "Fixed."
