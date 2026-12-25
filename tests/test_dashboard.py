import os, threading
from http.server import ThreadingHTTPServer

import pytest

from gm import config, setup, ui
from gm.util import write_json


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path / "home"))
    setup.init(tmp_path / "game")
    app = ui.App(tmp_path / "game")
    app.act("new_session", {"game": "Reef"})
    write_json(config.load(app.store.repo()).state / "plans" / "crate-1.json",
               {"recipe": "export_prop", "tasks": [{"id": "model", "role": "builder", "brief": "<b>a crate</b>",
                                                   "owned_paths": ["assets/reef/crate.py"]}]})
    return app


def test_numbers_come_from_what_happened(app):
    d = app.get("/api/dashboard", {})
    assert d["progress"] == {"done": 0, "total": 1, "percent": 0}
    assert d["outstanding"][0]["branch"] == "gm/crate-1/model" and d["games"][0]["tasks"] == 1
    assert d["workers"][0]["title"] == "Reef" and d["metrics"]["jobs"] == 1


def test_fire_only_takes_worker_branches(app):
    with pytest.raises(ValueError):
        app.act("fire", {"branch": "main"})
    app.act("fire", {"branch": "gm/crate-1/model"})


def test_page_renders_without_errors(app):
    sync = pytest.importorskip("playwright.sync_api")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("GM_CHROMIUM") or None)
        page = browser.new_page()
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.goto(f"http://127.0.0.1:{server.server_port}/?t={app.token}")
        page.get_by_role("button", name="Dashboard").click()
        page.locator(".dashboard table").first.wait_for()
        assert page.get_by_text("<b>a crate</b>").count() == 1 and problems == []  # shown as text
        assert "0 of 1 tasks done" in page.locator(".meter").inner_text()
        assert page.locator(".chart").count() == 5 and page.locator(".chart svg").count() == 1
        page.get_by_label("Measure").select_option("game")
        assert page.get_by_label("Which").input_value() == "reef"
        page.get_by_label("Measure").select_option("bot")
        assert page.get_by_label("Which").input_value() == "builder" and problems == []
        browser.close()
    server.shutdown()
