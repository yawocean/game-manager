import threading
import time

from gm import setup, ui
from gm.harness import Harness


def wait(f):
    deadline = time.monotonic() + 3
    while not f() and time.monotonic() < deadline:
        time.sleep(.01)
    assert f()


def test_mid_task_correction_is_acknowledged_and_invalidates_old_generation(tmp_path, monkeypatch):
    repo = tmp_path / "game"
    setup.init(repo)
    app = ui.App(repo)
    r = app.store.get(app.act("new_session", {})["id"])
    started, release = threading.Event(), threading.Event()
    called = []

    def handle(h, message):
        called.append(message)
        if len(called) == 1:
            started.set()
            release.wait(3)
            assert not h.current()
        else:
            assert h.current()
            h.say("The top will be green.")

    monkeypatch.setattr(Harness, "handle", handle)
    app.act("send", {"session": r.meta["id"], "text": "Make a block with a blue top."})
    assert started.wait(2)
    try:
        app.act("send", {"session": r.meta["id"], "text": "Wait, can you change the top to green?"})
        assert any(e["kind"] == "steer" for e in r.meta["events"])
        assert len(called) == 1
    finally:
        release.set()
    wait(lambda: len(called) == 2 and not r.busy)
    assert "blue top" in called[1] and "top to green" in called[1]
    assert any(e["text"] == "The top will be green." for e in r.meta["events"])


def test_status_question_does_not_cancel_the_running_generation(tmp_path, monkeypatch):
    repo = tmp_path / "game"
    setup.init(repo)
    app = ui.App(repo)
    r = app.store.get(app.act("new_session", {})["id"])
    started, release = threading.Event(), threading.Event()

    def handle(h, message):
        h.say("Running the mesh checks.")
        started.set()
        release.wait(3)
        assert h.current()

    monkeypatch.setattr(Harness, "handle", handle)
    r.send("Build a block.")
    assert started.wait(2)
    try:
        first = r.revision
        r.send("Which file are you editing right now?")
        r.send("thanks")
        r.send("What about green?")
        assert r.revision is first and not first.cancelled.is_set()
        r.send("What's the progress?")
        assert r.busy
        assert any(e["kind"] == "progress" and "mesh checks" in e["text"] for e in r.meta["events"])
    finally:
        release.set()


def test_correction_rejects_a_candidate_even_if_old_proof_passes(tmp_path, monkeypatch):
    from gm import harness
    repo = tmp_path / "game"
    setup.init(repo)
    h = Harness(repo)
    revision = harness.Revision("blue")
    applied = []
    monkeypatch.setattr(harness.gates, "commands", lambda _: [])
    monkeypatch.setattr(harness.merge, "integrate", lambda *args: {
        "candidate": "candidate", "target_sha": "base", "branch": "gm/job/integration-0"})
    monkeypatch.setattr(harness, "git", lambda *args: "")
    monkeypatch.setattr(harness.merge, "admit", lambda *args, **kwargs: applied.append(True))

    def prove(*args):
        revision.supersede()
        return tmp_path / "proof"

    monkeypatch.setattr(harness.evidence, "produce", prove)
    token = harness.TURN.set(revision)
    try:
        task = type("Task", (), {"id": "top", "owned_paths": ["assets/"]})()
        result = h.land("job", "recipe", [task], {"top": {"branch": "worker"}}, "base", "main")
    finally:
        harness.TURN.reset(token)
    assert result == "superseded" and applied == []
