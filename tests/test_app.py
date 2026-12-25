import functools, threading, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from gm import setup, skills, ui
from gm.browser import Browser, normalize
from gm.util import git


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    repo = tmp_path / "game"
    setup.init(repo)
    return ui.App(repo)


def test_sessions_rename_search_delete(app):
    sid = app.act("new_session", {})["id"]
    app.act("rename", {"session": sid, "title": "Barrel work"})
    assert app.get("/api/search", {"q": "barrel"})["sessions"][0]["session"] == sid
    app.act("delete", {"session": sid})
    assert not app.store.listing()[0]["sessions"]


def test_only_registered_repos_and_tracked_files(app, tmp_path):
    with pytest.raises(PermissionError):
        app.get("/api/files", {"repo": "/etc"})
    with pytest.raises(PermissionError):
        app.get("/api/file", {"path": "../../etc/passwd"})
    with pytest.raises(PermissionError):
        app.get("/api/diff", {"ref": "--output=/tmp/x"})
    with pytest.raises(ValueError, match="gm init"):
        app.act("add_repo", {"path": str(tmp_path)})
    with pytest.raises(ValueError, match="verified"):
        sid = app.act("new_session", {})["id"]
        app.act("settings", {"session": sid, "model": "made-up"})


def test_schedule_runs_when_due(app):
    now = [1_000_000.0]
    app.schedules.clock = lambda: now[0]
    with pytest.raises(ValueError, match="5 minutes"):
        app.act("schedule_save", {"title": "t", "prompt": "p", "kind": "every", "minutes": 1})
    task = app.act("schedule_save", {"title": "nightly", "prompt": "/lint", "kind": "every", "minutes": 5})
    assert app.schedules.tick() == []
    now[0] += 301
    [sid] = app.schedules.tick()
    for _ in range(100):
        if app.store.get(sid).meta["status"] == "done":
            break
        time.sleep(0.05)
    assert any("clean" in e["text"] for e in app.store.get(sid).meta["events"])
    assert app.schedules.all()[0]["next_run"] > task["next_run"]


def test_skills_listed(app, tmp_path):
    d = tmp_path / "claude/skills/rigging"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: rigging\ndescription: rig things\n---\nbody")
    assert skills.installed(tmp_path)[0]["description"] == "rig things"


def test_browser_address_rules():
    assert normalize("localhost:3000") == "http://localhost:3000"
    assert normalize("how to rig") .startswith("https://duckduckgo.com/?q=")
    with pytest.raises(ValueError):
        normalize("file:///etc/passwd")


def test_browser_real_page(tmp_path):
    pytest.importorskip("playwright")
    (tmp_path / "index.html").write_text("<title>Yak page</title><input autofocus>")
    quiet = functools.partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = Browser(tmp_path / "profile", blocked_port=1)
    state = browser.call("open", url=f"127.0.0.1:{server.server_port}")
    assert state["tabs"] == ["Yak page"]
    assert browser.call("shot")[:2] == b"\xff\xd8"
    with pytest.raises(RuntimeError):
        browser.call("open", url="127.0.0.1:1")  # the app's own port is blocked
    server.shutdown()


def test_side_chat_reaches_lead_as_a_note_only(app, monkeypatch):
    from gm import side
    monkeypatch.setattr(side, "reply", lambda meta, text: {"reply": "ok", "note_for_lead": "make it red"})
    main = app.act("new_session", {})["id"]
    child = app.act("side_chat", {"session": main})["id"]
    app.act("send", {"session": child, "text": "I want red"})
    for _ in range(100):
        if app.store.get(child).meta["status"] == "done":
            break
        time.sleep(0.05)
    parent = app.store.get(main).meta
    assert not parent["events"]  # nothing lands in the main chat
    assert side.with_notes(parent, "/lint") == "/lint"
    assert "make it red" in side.with_notes(parent, "go on") and not parent["notes"]
    with pytest.raises(ValueError):
        app.act("side_chat", {"session": main, "agent": "main"})
    app.act("delete", {"session": main})
    assert not app.store.runners
