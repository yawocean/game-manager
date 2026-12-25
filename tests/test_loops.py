import os, threading
from http.server import ThreadingHTTPServer

import pytest

from gm import brain, loops, setup, ui


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path / "home"))
    setup.init(tmp_path / "game")
    return ui.App(tmp_path / "game")


def test_each_brain_keeps_its_own_loops_and_bad_wires_are_dropped(app):
    repo = app.store.repo()
    other = brain.create(repo, "Tundra")
    loop = loops.starter()
    loop["title"] = "Mine"
    loop["edges"] += [["plan", "nope", "build"], ["ghost", "next", "plan"]]
    saved = app.act("loop_save", {"loop": loop, "brain": other})
    assert saved["edges"] == loops.starter()["edges"]
    assert app.get("/api/loops", {"brain": other})["loops"][0]["title"] == "Mine"
    assert app.get("/api/loops", {})["loops"][0]["title"] == "Make an asset"
    with pytest.raises(ValueError):
        loops.clean({"id": "../x", "nodes": []})


def test_a_typed_step_goes_to_the_lead(app, monkeypatch):
    sent = []
    loop = loops.starter()
    loop["nodes"].append({**loops.card("c1", "Paint", "", [], 0, 0), "request": "paint it warm"})
    loop["edges"].append(["ship", "next", "c1"])
    app.act("loop_save", {"loop": loop})
    session = app.act("new_session", {"game": "Reef"})["id"]
    real = app.act
    monkeypatch.setattr(app, "act", lambda name, a: sent.append(a) if name == "send" else real(name, a))
    app.act("loop_assign", {"loop": "make-an-asset", "node": "c1", "session": session})
    assert sent[0]["session"] == session
    assert "paint it warm" in sent[0]["text"] and "after: Ship" in sent[0]["text"]


def test_cards_render_move_and_open(app):
    sync = pytest.importorskip("playwright.sync_api")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.act("new_session", {"game": "Reef"})
    with sync.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("GM_CHROMIUM") or None)
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.goto(f"http://127.0.0.1:{server.server_port}/?t={app.token}")
        page.get_by_role("button", name="Loops").click()
        card = page.locator('.lcard[data-id="plan"]')
        card.click()
        page.locator(".ldetail li").first.wait_for()
        box = page.locator('.lcard[data-id="plan"] .lhead').bounding_box()
        page.mouse.move(box["x"] + 20, box["y"] + 10)
        page.mouse.down()
        page.mouse.move(box["x"] + 20, box["y"] + 210, steps=5)
        page.mouse.up()
        name = next(r.meta.get("brain", "") for r in app.store.runners.values())  # the game's own brain
        def moved():
            with brain.use(name):
                return loops.load(app.store.repo())[0]["nodes"][0]["y"] > 200
        for _ in range(50):
            if moved():
                break
            page.wait_for_timeout(100)
        assert moved() and problems == []
        browser.close()
    server.shutdown()
