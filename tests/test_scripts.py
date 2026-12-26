import os, threading
from http.server import ThreadingHTTPServer

import pytest

from gm import scripts, ui


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path / "home"))
    first = tmp_path / "site"
    first.mkdir()
    (first / "build.py").write_text("print('mine')\n")
    app = ui.App(None)
    app.act("add_folder", {"path": str(first)})
    return app


def test_any_folder_can_be_added_and_scripts_reviewed(app):
    repo = app.store.repo()
    one = lambda: next(f for f in scripts.listing(repo)["files"] if f["path"] == "build.py")
    assert one()["state"] == "new"
    app.act("code_approve", {"path": "build.py"})
    assert one()["state"] == "approved"
    open(os.path.join(repo, "build.py"), "a").write("print(2)\n")
    assert one()["state"] == "changed since approval"
    kept = app.act("code_kill", {"path": "build.py"})["trash"]
    assert open(kept).read().startswith("print('mine')") and not os.path.exists(os.path.join(repo, "build.py"))


@pytest.mark.parametrize("path", ["gm.toml", "../x.py", "tests/a.py", "gm/a.py", ".gm/a.py"])
def test_engine_checks_and_outside_files_cannot_be_touched(app, path):
    repo = app.store.repo()
    target = os.path.join(repo, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if not os.path.exists(target):
        open(target, "w").write("x")
    with pytest.raises(ValueError):
        app.act("code_kill", {"path": path})
    assert os.path.exists(target)


def test_home_folder_is_refused(app):
    with pytest.raises(ValueError):
        app.act("add_folder", {"path": "~"})


def test_code_tab_renders(app):
    sync = pytest.importorskip("playwright.sync_api")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("GM_CHROMIUM") or None)
        page = browser.new_page()
        problems = []
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.goto(f"http://127.0.0.1:{server.server_port}/?t={app.token}")
        page.get_by_role("button", name="Scripts", exact=True).click()
        page.get_by_role("button", name="build.py").click()
        page.locator(".source", has_text="print('mine')").wait_for()
        assert problems == []
        browser.close()
    server.shutdown()


def test_picker_browses_folders_and_opens_one(app, tmp_path):
    sync = pytest.importorskip("playwright.sync_api")
    (tmp_path / "other").mkdir()
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("GM_CHROMIUM") or None)
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/?t={app.token}")
        page.locator("#statusbar button").first.click()
        page.locator("#menu button", has_text="Open folder").click()
        box = page.get_by_label("Path or GitHub address")
        box.fill(str(tmp_path))
        box.press("Enter")
        page.locator(".picklist button", has_text="other").click()
        page.locator(".picklist button", has_text="..").wait_for()
        page.wait_for_timeout(300)
        page.get_by_role("button", name="Open", exact=True).click()
        for _ in range(100):
            if str(tmp_path / "other") in app.store.repos():
                break
            page.wait_for_timeout(100)
        assert str(tmp_path / "other") in app.store.repos()
        browser.close()
    server.shutdown()


def test_new_session_is_a_screen_and_typing_starts_it(app, monkeypatch):
    sync = pytest.importorskip("playwright.sync_api")
    sent, real = [], app.act
    monkeypatch.setattr(app, "act", lambda n, a: sent.append(a["text"]) or {} if n == "send" else real(n, a))
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("GM_CHROMIUM") or None)
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/?t={app.token}")
        for _ in range(2):  # the same first words twice still make two projects
            page.get_by_role("button", name="New", exact=True).click()
            page.locator(".greet").wait_for()
            page.fill("#prompt", "Fix the login page please now")
            page.press("#prompt", "Enter")
            page.locator(".greet").wait_for(state="detached")
        assert sent == ["Fix the login page please now"] * 2
        assert sorted(r.meta["game"] for r in app.store.runners.values()) == ["fix-the-login-page", "fix-the-login-page-2"]
        browser.close()
    server.shutdown()


def test_open_folder_uses_the_system_dialog_when_the_app_has_one(app, tmp_path):
    from types import SimpleNamespace
    from gm import desktop
    assert app.act("browse", {}) == {"native": False}  # in a browser the built-in picker is used
    asked = []
    window = SimpleNamespace(create_file_dialog=lambda kind, directory: asked.append((kind, directory)) or (str(tmp_path),))
    webview = SimpleNamespace(FOLDER_DIALOG=20)
    app.pick_folder = lambda start: desktop.folder_dialog(webview, window, start)
    assert app.act("browse", {}) == {"native": True, "path": str(tmp_path)}
    assert asked[0][0] == 20
    window.create_file_dialog = lambda *a, **k: None  # cancelled
    assert app.act("browse", {}) == {"native": True, "path": None}
