import json, os, threading, time
from http.server import ThreadingHTTPServer

import pytest

from gm import config, floor, scheduler, setup, ui
from gm.util import write_json


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path / "home"))
    setup.init(tmp_path / "game")
    return ui.App(tmp_path / "game")


def session(app, game="Reef"):
    return app.store.runners[app.act("new_session", {"game": game})["id"]]


def say(runner, kind, text, ago=0):
    runner.meta["events"].append({"kind": kind, "text": text, "t": time.time() - ago})


def job(app, name, tasks, plan=True):
    """tasks: id -> (state, seconds since it changed)"""
    cfg = config.load(app.store.repo())
    if plan:
        write_json(cfg.state / "plans" / f"{name}.json", {"recipe": "export_prop", "tasks": [
            {"id": t, "role": "builder", "brief": f"<img src=x onerror=alert(1)> {t}", "owned_paths": [f"assets/reef/{t}.py"]} for t in tasks]})

    def tx(s):
        for t, (state, ago) in tasks.items():
            if state != "planned":
                s["jobs"][f"{name}/{t}"] = {"state": state, "need": {}, "branch": f"gm/{name}/{t}"}
                s["events"].append({"t": time.time() - ago, "kind": "granted" if state == "running" else state, "job": f"{name}/{t}"})
    scheduler.from_config(cfg)._tx(tx)
    return cfg


def logged(cfg, name, task, text):
    path = cfg.state / "guests" / name / task / "artifacts" / "events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def look(app):
    d = app.get("/api/floor", {})
    return d, {a["name"]: a for a in d["agents"]}


def test_an_empty_floor_has_only_the_lead(app):
    d, people = look(app)
    assert d["lead"]["status"] == "idle" and people == {} and d["rooms"] == [] and d["mail"] == [] and not any(d["counts"].values())


def test_only_workers_who_are_really_there_have_a_desk(app):
    session(app)
    job(app, "never-ran", {"idea": ("planned", 0)})
    job(app, "old", {"model": ("done", floor.LEAVES + 60)})
    job(app, "crate", {"model": ("running", 5), "paint": ("done", 5), "lid": ("failed", 5), "fired": ("stopped", 5), "check": ("planned", 0)})
    d, people = look(app)
    assert {n: a["status"] for n, a in people.items()} == {"Reef": "idle", "model": "working", "paint": "done", "lid": "error", "check": "queued"}
    assert [r["key"] for r in d["rooms"]] == ["reef"] and d["counts"] == {"working": 1, "waiting": 0, "done": 1, "queued": 1, "trouble": 1}
    assert people["model"]["session"] == people["Reef"]["session"] and people["model"]["branch"] == "gm/crate/model"


def test_a_worker_stands_where_its_last_tool_is(app):
    cfg = job(app, "crate", {"model": ("running", 5)})
    for tool, station in {"Read": "shelf", "Edit": "shelf", "Bash": "terminal", "WebSearch": "web", "TodoWrite": "board", "Unknown": ""}.items():
        logged(cfg, "crate", "model", '{"tool": "Old"}\n' + json.dumps({"t": 1, "tool": tool, "target": "a.py"}) + '\n{"t": 2, "to')  # half written
        a = look(app)[1]["model"]
        assert (a["tool"], a["target"], a["station"]) == (tool, "a.py", station)
    job(app, "crate", {"model": ("done", 1)}, plan=False)
    assert look(app)[1]["model"]["station"] == ""  # a finished worker is not at a tool


def test_sessions_show_their_own_words_tool_and_question(app):
    r = session(app)
    say(r, "you", "make a crate"); say(r, "gm", "On it."); say(r, "gm", "  · Read crate.py")
    a = look(app)[1]["Reef"]
    assert (a["status"], a["station"], a["says"], a["asked"]) == ("idle", "", "On it.", "make a crate")
    r.busy = True
    d, people = look(app)
    assert (people["Reef"]["tool"], people["Reef"]["station"], d["lead"]["status"]) == ("Read", "shelf", "working")
    r.question = "Merge?"
    d, people = look(app)
    assert people["Reef"]["status"] == d["lead"]["status"] == "waiting" and people["Reef"]["question"] == "Merge?" and d["counts"]["waiting"] == 1


def test_mail_is_recent_and_goes_between_the_right_desks(app):
    r = session(app)
    say(r, "you", "old", ago=floor.MAIL + 5); say(r, "you", "new")
    side = app.store.runners[app.act("side_chat", {"session": r.meta["id"], "agent": None})["id"]]
    say(side, "gm", "  · passed to the Lead: use oak")
    job(app, "crate", {"model": ("done", 1)})
    assert {a["room"] for a in look(app)[0]["agents"]} == {"reef"}
    me = "s:" + r.meta["id"]
    assert {(m["from"], m["to"]) for m in look(app)[0]["mail"]} == {("owner", me), ("s:" + side.meta["id"], me), ("w:gm/crate/model", me)}


def test_the_floor_draws_and_its_panel_works(app):
    sync = pytest.importorskip("playwright.sync_api")
    r = session(app)
    session(app, "Tundra")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def until(page, script, want=True):
        for _ in range(80):
            if (got := page.evaluate(script)) == want:
                return
            page.wait_for_timeout(100)
        raise AssertionError(f"{script}: {got!r}")
    with sync.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("GM_CHROMIUM") or None)
        page = browser.new_page()
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.goto(f"http://127.0.0.1:{server.server_port}/?t={app.token}")
        page.get_by_role("button", name="Floor", exact=True).click()
        page.locator(".fcard").nth(1).wait_for()
        cfg = job(app, "crate", {"model": ("running", 1), "bake": ("running", 1), "check": ("running", 1), "lid": ("granted", 1)})
        for busy in ("model", "bake", "check"):
            logged(cfg, "crate", busy, '{"t": 1, "tool": "Bash", "target": "make"}\n')
        page.locator(".fcard", has_text="model").click()
        panel = page.locator(".fpanel")
        assert "<img src=x onerror=alert(1)> model" in panel.inner_text() and panel.locator("img").count() == 0
        assert "null" not in panel.inner_text() and "object" not in panel.inner_text()
        until(page, "[...Floor.people.values()].find(p => p.a.name === 'model').goal", "terminal")
        # nobody walks through furniture: every station and desk can be reached from every door
        assert page.evaluate("""() => { const B = Floor.build, spots = [...Object.values(B.desks).map(d => [d.u, d.v]), ...Object.values(B.spots).flatMap(s => Array.isArray(s) ? [s] : Object.values(s))];
            return B.rooms.flatMap(r => spots.filter(s => !route(B, r.door, s)).map(s => [r.key, ...s])); }""") == []
        # labels settle clear of each other, and a room with nobody busy has its lights down
        until(page, """(() => { const d = Floor.drawn.filter(l => l.top !== undefined); return d.length > 4 && !d.some((a, i) => d.some((b, j) => j > i
            && Math.abs(a.x - b.x) < (a.w + b.w) / 2 && a.top < b.top + b.h && b.top < a.top + a.h)); })()""")
        rooms = page.get_by_role("group", name="Rooms")
        assert rooms.get_by_role("button").all_inner_texts() == ["All", "Reef", "Tundra"]
        until(page, "Floor.build.rooms.find(r => r.key === 'tundra').quiet > .9 && Floor.build.rooms.find(r => r.key === 'reef').quiet < .1")
        rooms.get_by_role("button", name="Tundra").click()
        until(page, "(() => { const r = Floor.build.rooms.find(r => r.key === 'tundra'), [x, y] = iso(r.u + r.W / 2, r.v + FD / 2); return Math.abs(Floor.cam.x - x) < 90 && Math.abs(Floor.cam.y - y) < 90; })()")
        assert rooms.get_by_role("button", name="Tundra").get_attribute("aria-pressed") == "true"
        rooms.get_by_role("button", name="All").click()
        page.locator(".fcard", has_text="lid").click()
        panel.get_by_role("button", name="Fire").click()
        page.locator("dialog, .modal, [role=dialog]").get_by_role("button", name="Fire").click()
        until(page, "[...Floor.people.values()].some(p => p.a.name === 'lid') || !Floor.panel.hidden", False)  # it walks out and its panel closes
        r.question = "Merge?"
        page.locator(".fcard", has_text="Reef").click()
        panel.get_by_text("Merge?", exact=True).wait_for()
        page.emulate_media(reduced_motion="reduce")
        until(page, "Floor.running", False)
        page.get_by_role("button", name="Loops").click()
        until(page, "Floor.canvas.isConnected || Floor.running", False)
        assert problems == []
        browser.close()
    server.shutdown()


def test_a_finished_worker_keeps_its_report_and_pictures(app):
    import pytest
    from gm import reports
    job(app, "j-1", {"visuals": ("done", 0)})
    cfg = config.load(app.store.repo())
    home = reports.folder(cfg, "gm/j-1/visuals")
    home.mkdir(parents=True, exist_ok=True)
    (home / "report.md").write_text("I made it pretty.")
    (home / "shot-1.png").write_bytes(b"png")
    worker = look(app)[1]["visuals"]
    assert worker["report"] == "I made it pretty." and worker["shots"] == ["shot-1.png"]
    assert app.get("/api/shot", {"branch": "gm/j-1/visuals", "name": "shot-1.png"})["src"].startswith("data:image/png")
    for branch, name in (("gm/j-1/visuals", "../report.md"), ("gm/../x", "shot-1.png")):
        with pytest.raises(ValueError):
            app.get("/api/shot", {"branch": branch, "name": name})
