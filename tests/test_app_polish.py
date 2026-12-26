"""Behaviour bugs found in the app review, backend and real front end (no model calls)."""
import os, sys, threading, time
from http.server import ThreadingHTTPServer

import pytest

from gm import brain, browser, side, setup, ui
from gm.appstate import RepoLock
from gm.util import git


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("GM_CLAUDE_BIN", str(tmp_path / "no-claude"))
    setup.init(tmp_path / "game")
    return ui.App(tmp_path / "game")


def wait(check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.03)
    return False


# ---- backend -----------------------------------------------------------------------------
def test_branches_button_has_an_endpoint(app):
    git(app.store.repo(), "branch", "gm/job/a")
    b = app.get("/api/branches", {})
    assert b["branches"] == ["gm/job/a"] and b["current"] == "main" and not b["dirty"]


def test_non_ascii_files_open_and_symlinked_folder_is_refused(app, tmp_path):
    repo = tmp_path / "game"
    (repo / "café.txt").write_text("bonjour", encoding="utf-8")
    (repo / "docs").mkdir()
    (repo / "docs/note.txt").write_text("inside")
    git(repo, "add", "café.txt", "docs")
    assert "café.txt" in app.get("/api/files", {})["files"]
    assert app.get("/api/file", {"path": "café.txt"})["text"] == "bonjour"
    (tmp_path / "secret").mkdir()
    (tmp_path / "secret/note.txt").write_text("outside")
    (repo / "docs").rename(repo / "old")
    os.symlink(tmp_path / "secret", repo / "docs", target_is_directory=True)
    with pytest.raises(PermissionError):
        app.get("/api/file", {"path": "docs/note.txt"})


def test_yak_opens_on_the_launch_repo_and_survives_a_moved_one(app, tmp_path):
    setup.init(tmp_path / "second")
    again = ui.App(tmp_path / "second")
    assert again.get("/api/boot", {})["repo"] == str((tmp_path / "second").resolve())
    (tmp_path / "game").rename(tmp_path / "moved")
    assert [r["name"] for r in again.get("/api/boot", {})["repos"]] == ["second"]


def test_same_game_cannot_be_created_twice_at_once(app):
    def create():
        try:
            app.act("new_session", {"game": "Reef"})
        except ValueError:
            pass
    threads = [threading.Thread(target=create) for _ in range(4)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert len(app.store.runners) == 1


def test_names_without_letters_do_not_share_a_brain(app):
    with pytest.raises(ValueError, match="letter"):
        app.act("new_session", {"game": "雪山"})
    assert not app.store.runners and brain.names(app.store.repo()) == [""]


def test_upload_never_replaces_an_earlier_attachment(app):
    up = lambda data: app.act("upload", {"name": "ref.png", "data": data})["path"]
    first, second = up("YQ=="), up("Yg==")
    assert first != second and open(first).read() == "a" and up("YQ==") == first


def test_terminal_timeout_ends_children_and_stdin_is_closed(app, monkeypatch, tmp_path):
    monkeypatch.setattr(ui, "TERMINAL_TIMEOUT", 1)
    code = "import time;time.sleep(3);open('late','w')"
    out = app.act("terminal", {"command": f'"{sys.executable}" -c "{code}" | more'})
    assert out["code"] == -1
    time.sleep(2.5)
    assert not (tmp_path / "game/late").exists()
    monkeypatch.setattr(ui, "TERMINAL_TIMEOUT", 20)
    read = app.act("terminal", {"command": f'"{sys.executable}" -c "import sys;print(len(sys.stdin.read()))"'})
    assert read == {"output": "0\n", "code": 0}


def test_side_chat_decision_survives_a_failed_lead_turn(app, monkeypatch):
    from gm.harness import Harness
    r = app.store.get(app.act("new_session", {})["id"])
    r.meta["notes"] = ["(gm/a) make it red"]
    monkeypatch.setattr(Harness, "lead", lambda self, m: (_ for _ in ()).throw(RuntimeError("limit")))
    r.send("go on")
    assert wait(lambda: r.meta["status"] == "error" and not r.busy)
    assert r.meta["notes"] == ["(gm/a) make it red"]
    seen = []
    monkeypatch.setattr(Harness, "lead", lambda self, m: seen.append(m) or {"reply": "ok", "tasks": []})
    r.send("again")
    assert wait(lambda: r.meta["status"] == "done" and not r.busy)
    assert "make it red" in seen[0] and not r.meta["notes"]


def test_auto_run_setting_and_command_agree(app):
    sid = app.act("new_session", {})["id"]
    r = app.store.get(sid)
    r.send("/auto")
    assert wait(lambda: r.meta.get("auto") is True and not r.busy)
    app.act("settings", {"session": sid, "auto": False})
    assert r.harness.auto is False  # also for a turn already running


def test_stop_reaches_a_job_waiting_for_another_session():
    lock, stopped, errors = threading.Lock(), [], []
    lock.acquire()

    def job():
        try:
            with RepoLock(lock, lambda: bool(stopped)):
                errors.append("ran")
        except RuntimeError as e:
            errors.append(str(e))
    t = threading.Thread(target=job)
    t.start()
    stopped.append(1)
    t.join(3)
    assert "stopped" in errors[0] and lock.locked()


def test_schedule_edit_keeps_place_and_game_stays_in_its_repo(app):
    save = lambda **k: app.act("schedule_save", {"prompt": "p", "kind": "daily", "at": "09:00", **k})
    a, _ = save(title="a"), save(title="b")
    save(**{**a, "enabled": False})
    assert [t["title"] for t in app.schedules.all()] == ["a", "b"]
    with pytest.raises(ValueError, match="not a game"):
        save(title="c", game="elsewhere")


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs tzset")
def test_daily_time_holds_across_a_clock_change(app, monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        before = time.mktime((2026, 3, 7, 10, 0, 0, 0, 0, -1))  # clocks change on March 8
        run = time.localtime(app.schedules.next_time({"kind": "daily", "at": "09:00"}, before))
        assert (run.tm_mday, run.tm_hour) == (8, 9)
    finally:
        monkeypatch.undo()
        time.tzset()


def test_browser_blocks_only_the_app_itself(tmp_path):
    class Route:
        def __init__(self, url):
            self.request, self.did = type("R", (), {"url": url}), ""
        abort = lambda self: setattr(self, "did", "abort")
        continue_ = lambda self: setattr(self, "did", "go")
    b = browser.Browser(tmp_path, blocked_port=8765)

    def did(url):
        r = Route(url)
        b._route(r)
        return r.did
    assert did("http://127.0.0.1:8765/") == did("http://me@localhost:8765/") == did("file:///x") == "abort"
    assert did("http://127.0.0.1:8766/") == did("https://a.com/?u=http://127.0.0.1:8765") == "go"


def test_closing_another_tab_keeps_the_open_one(tmp_path):
    pytest.importorskip("playwright")
    b = browser.Browser(tmp_path / "p")
    b.call("new_tab"), b.call("new_tab")
    assert b.call("close_tab", index=0)["active"] == 1
    assert b.call("close_tab", index=1)["active"] == 0


# ---- front end ---------------------------------------------------------------------------
@pytest.fixture
def page(app):
    sync = pytest.importorskip("playwright.sync_api")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.act("new_session", {"game": "Reef"})
    app.act("new_session", {"game": "Tundra"})
    with sync.sync_playwright() as p:
        chrome = p.chromium.launch(executable_path=os.environ.get("GM_CHROMIUM") or None)
        page = chrome.new_page(viewport={"width": 1280, "height": 800})
        page.problems = []
        page.on("pageerror", lambda e: page.problems.append(str(e)))
        page.on("console", lambda m: page.problems.append(m.text) if m.type == "error" else None)
        page.set_default_timeout(6000)
        page.goto(f"http://127.0.0.1:{server.server_port}/?t={app.token}")
        page.wait_for_selector("#prompt")
        yield page
        chrome.close()
    server.shutdown()


def item(page, title):
    return page.locator(".item > button:first-child", has_text=title)


def test_every_view_pane_and_menu_opens_cleanly(page):
    for name in ("Search", "Scheduled", "Your library", "Plugins & skills"):
        page.get_by_role("button", name=name, exact=True).click()
        assert page.locator("#main h1").inner_text()
    item(page, "Reef").click()
    for pane in ("Files", "Changes", "Terminal", "Second brain", "Proof"):
        page.locator("#main header").get_by_role("button", name=pane).click()
        page.wait_for_selector(".pane-body > *")
    page.locator("#statusbar").get_by_role("button", name="Branches").click()
    page.locator("#menu .title", has_text="On main").wait_for()
    assert "On main" in page.locator("#menu").inner_text()
    page.keyboard.press("Escape")
    assert page.locator("#menu").is_hidden() and not page.locator(".toast.bad").count()
    assert page.problems == []


def test_draft_survives_navigation_and_escape_cancels_a_form(page):
    page.fill("#prompt", "half a thought")
    title = page.locator("#main h1").inner_text()
    page.keyboard.press("Control+k")
    page.wait_for_selector("input[aria-label=Search]")
    item(page, title).click()
    assert page.input_value("#prompt") == "half a thought"
    page.get_by_role("button", name="New", exact=True).click()
    page.locator(".greet").wait_for()  # a blank screen, not a dialog
    assert page.locator("#modal").is_hidden() and page.input_value("#prompt") == ""
    page.locator("#statusbar button").first.click()
    page.locator("#menu button", has_text="Open folder").click()
    page.wait_for_selector("#modal form")
    assert page.evaluate("document.querySelector('#app').inert")
    page.keyboard.press("Escape")
    assert page.locator("#modal").is_hidden() and not page.evaluate("document.querySelector('#app').inert")


def test_slash_can_be_typed_and_a_command_keeps_the_attachment(page):
    page.focus("#prompt")
    page.keyboard.type("/")
    page.wait_for_selector("#menu:not([hidden])")
    page.keyboard.type("lint")
    assert page.input_value("#prompt") == "/lint" and page.locator("#menu").is_hidden()
    page.fill("#prompt", "/tmp/ref.png")
    page.get_by_role("button", name="Commands and skills").click()
    page.locator("#menu button", has_text="/ingest").click()
    assert page.input_value("#prompt") == "/ingest /tmp/ref.png"


def test_menu_button_toggles_and_arrows_move(page):
    more = page.get_by_role("button", name="More", exact=True)
    more.click()
    page.keyboard.press("ArrowDown")
    assert "Fix open" not in page.evaluate("document.activeElement.textContent")  # disabled, skipped
    more.click()
    assert page.locator("#menu").is_hidden()


def test_open_pane_follows_the_session_brain(app, page):
    with brain.use("reef"):
        brain.write_page(app.store.repo(), "concepts", "coral", "Coral", "Reef only.")
    item(page, "Tundra").click()
    page.locator("#main header").get_by_role("button", name="Second brain").click()
    with page.expect_request(lambda r: "/api/graph" in r.url and "brain=reef" in r.url, timeout=1500):
        item(page, "Reef").click()


def test_deleted_open_session_does_not_flood_errors(app, page):
    title = page.locator("#main h1").inner_text()
    [sid] = [i for i, r in app.store.runners.items() if r.meta["title"] == title]
    app.act("delete", {"session": sid})
    page.wait_for_timeout(4500)
    assert page.locator(".toast.bad").count() <= 1
    assert page.locator("#main h1").inner_text() == "New session"


@pytest.mark.parametrize("width", [700, 961, 1100])
def test_nothing_is_cut_off_in_a_narrow_window(page, width):
    page.set_viewport_size({"width": width, "height": 420})
    page.evaluate("document.querySelector('#app').classList.remove('no-side')")
    page.evaluate("showPane('files')")
    page.wait_for_timeout(500)
    places = lambda: (page.locator("#pane").bounding_box(), page.get_by_role("button", name="Close pane").bounding_box())
    assert wait(lambda: places() == (page.wait_for_timeout(120), places())[1])  # done sliding, however busy the machine
    box, close = places()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width
    assert close["x"] + close["width"] <= box["x"] + box["width"]
    page.evaluate("showPane(null); go('scheduled')")
    page.get_by_role("button", name="New task").click()
    form = page.locator("#modal form").bounding_box()
    assert form["y"] >= 0 and form["y"] + form["height"] <= 420


def test_hidden_sidebar_leaves_the_tab_order_and_scroll_is_kept(app, page):
    for i in range(40):
        app.act("new_session", {"game": f"Game {i}"})
    page.locator(".item").nth(41).wait_for(state="attached")
    page.evaluate("document.querySelector('.list').scrollTop = 300; renderSidebar(true)")
    assert page.evaluate("document.querySelector('.list').scrollTop") == 300
    page.keyboard.press("Control+b")
    # waits for the slide-out to finish; a fixed sleep failed on a busy machine
    page.locator("#sidebar").wait_for(state="hidden")


def test_side_chat_opens_from_the_session_menu(page):
    page.get_by_role("button", name="Session options").first.click()
    page.locator("#menu button", has_text="Talk to an agent").click()
    page.locator("#menu button", has_text="About this session").click()
    page.locator(".statusbar .note").wait_for()
    assert page.get_by_role("button", name="Commands and skills").is_hidden() and page.problems == []


def test_yak_stands_on_the_message_box_and_follows_the_session(page):
    state = lambda: page.evaluate("Perch.box?.dataset.state")  # the page's CSP blocks wait_for_function
    assert wait(lambda: state() == "idle")
    assert page.evaluate("""() => { const c = Perch.box, d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 3; i < d.length; i += 4) n += d[i] > 200; return n / (d.length / 4); }""") > 0.15
    assert page.evaluate("getComputedStyle(Perch.box).pointerEvents") == "none"  # never in the way of a click
    page.evaluate("Perch.tell = () => {}")  # the session's own polls stay out of this
    for script, mood in (("Perch.status = 'working'", "work"), ("Perch.mood = 'happy'; Perch.until = 1e12", "happy"),
                          ("Perch.until = 0; Perch.status = 'idle'; Perch.active = -1e9", "sleep")):
        page.evaluate(script + "; Perch.wake()")
        assert wait(lambda: state() == mood), mood
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_timeout(300)
    before = page.evaluate("Perch.yak.t")
    page.wait_for_timeout(1300)
    assert page.evaluate("Perch.yak.t") == before


def test_live_chat_shows_measured_progress_and_inline_evidence(app, page, monkeypatch):
    from gm.harness import Harness
    started, release = threading.Event(), threading.Event()
    seen = []

    def handle(harness, text):
        seen.append(text)
        if len(seen) == 1:
            harness.say("Reading the block material.")
            started.set()
            release.wait(6)
            return
        harness.say("I’ll change the top to green.")
        harness.report("changes", files=[{"path": "materials/top.py", "added": 300, "deleted": 6}],
                       commit="example", branch="gm/example")
        harness.report("usage", input_tokens=104, output_tokens=52, cache_read_input_tokens=0,
                       seconds=1.2, model="Lead")
        harness.report("proof", verdict="PASS", packet="block-proof")

    monkeypatch.setattr(Harness, "handle", handle)
    item(page, "Reef").click()
    def send(value):
        page.locator("#prompt").fill(value)
        page.locator("#prompt").press("Enter")
    send("make a block with a blue top")
    assert started.wait(3)
    try:
        page.locator(".working").get_by_text("Reading the block material.", exact=False).wait_for()
        send("make the top green")
        page.get_by_text("Got it. I’m replacing the old instructions with your update.").wait_for()
    finally:
        release.set()
    page.get_by_text("+300", exact=True).wait_for()
    page.get_by_text("−6", exact=True).wait_for()
    page.get_by_text("104 in · 52 out", exact=False).wait_for()
    page.get_by_text("Proof: PASS", exact=True).wait_for()
    assert "make the top green" in seen[-1]


def test_dashboard_displays_real_quota_resume_entries(app, page):
    from gm import quota
    now = time.time()
    quota.observe({"rateLimitType": "seven_day", "utilization": .98, "resetsAt": now + 321})
    quota.schedule("block", repo=app.store.repo(), tasks=["top-material"], hold=quota.block())
    page.get_by_role("button", name="Dashboard", exact=True).click()
    page.get_by_text("Task control").wait_for()
    page.get_by_text("top-material", exact=True).wait_for()
    page.get_by_text("98%", exact=True).wait_for()
    page.get_by_text("Continues while Yak is open", exact=True).wait_for()
