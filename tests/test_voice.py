import threading, time

import pytest

from gm import setup, ui, voice


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path / "home"))
    setup.init(tmp_path / "game")
    return ui.App(tmp_path / "game")


def test_keys_can_be_changed_and_bad_ones_refused(app):
    assert voice.keys() == voice.DEFAULT_KEYS
    assert voice.set_key("talk", "Ctrl+Shift+V")["talk"] == "ctrl+shift+v"
    assert voice.set_key("talk", "mouse4")["talk"] == "mouse4"
    for bad in ("v", "space", "ctrl+banana", "", "ctrl+alt+esc"):
        with pytest.raises(ValueError):
            voice.set_key("talk", bad)


def test_commands_need_no_model_and_tasks_reach_the_session(app):
    said, sent = [], []
    reply = lambda text, on_text: (on_text("TASK: make a barrel"), "TASK: make a barrel")[1]
    helper = voice.Assistant(app, said.append, ask=reply)
    helper.hear("Status.")
    assert said[-1] == "Nothing is running."
    helper.hear("make a barrel")
    assert said[-1] == "Make a game session first."
    sid = app.act("new_session", {"game": "Reef"})["id"]
    real = app.act
    app.act = lambda name, a: sent.append(a) if name == "send" else real(name, a)
    helper.hear("make me a barrel")
    assert sent == [{"session": sid, "text": "make a barrel"}]


def test_reply_is_spoken_sentence_by_sentence(app):
    said = []

    def reply(text, on_text):
        for piece in ("First one. Sec", "ond one."):
            on_text(piece)
        return "First one. Second one."
    voice.Assistant(app, said.append, ask=reply).hear("hello")
    assert said == ["First one.", "Second one."]


def test_hold_to_talk_records_only_while_held(app):
    held, log, stopping, got = {"talk": False, "stop": False}, [], threading.Event(), []

    class Mic:
        start = lambda self: log.append("start")
        finish = lambda self: log.append("finish") or "hello"

    class Assistant:
        hear = lambda self, t: got.append(t)
        show = speak = lambda self, *a, **k: None

    speaker = type("S", (), {"hush": lambda self: None})()
    t = threading.Thread(target=voice.listen, args=(Assistant(), Mic(), speaker, stopping),
                         kwargs={"down": lambda c: held[c], "bound": lambda: {"talk": "talk", "stop": "stop"},
                                 "wait": 0.005})
    t.start()
    held["talk"] = True
    time.sleep(0.1)
    held["talk"] = False
    time.sleep(0.1)
    stopping.set()
    t.join()
    assert log == ["start", "finish"] and got == ["hello"]


def test_pet_speaks_on_changes_and_animates():
    from gm import pet
    assert pet.news({}, {"Reef": "done"}) == []  # nothing on first look
    assert pet.news({"Reef": "working"}, {"Reef": "done"}) == ["Reef is done. Nice and easy."]
    assert pet.news({"Reef": "working"}, {"Reef": "waiting"}) == ["Reef needs your OK, whenever you're ready."]
    assert pet.news({"Reef": "working"}, {"Reef": "error"}) == ["Reef hit a snag. Worth a look."]
    assert pet.news({"Reef": "waiting"}, {"Reef": "waiting"}) == []
    both = pet.news({"A": "working", "B": "working"}, {"A": "done", "B": "waiting"})
    assert [line[0] for line in both] == ["B", "A"]  # what needs the owner comes first
    assert len({len(row) for row in pet.ART["grid"] + pet.ART["parts"]}) == 1
    assert len(pet.ART["grid"]) == len(pet.ART["parts"])
    shade = lambda t, mood: [d[-1] for d in pet.dots(t, mood)]
    assert shade(1.0, "talking") != shade(1.0, "idle")
    assert shade(0.05, "idle") != shade(1.0, "idle")  # blink


def test_pet_poses_tell_the_moods_apart():
    from gm import pet
    span = lambda mood, part, seconds=60: [pet.pose(i / 30, mood)[part] for i in range(seconds * 30)]
    lids = sorted(span("idle", "lid"))
    assert 0.3 < lids[len(lids) // 2] < 0.6 and lids[-1] == 1  # half shut at rest, and it blinks
    assert max(span("idle", "mouth")) > 0.9  # yawns
    assert max(span("idle", "chew")) > 0.8 and max(span("idle", "left")) > 0.6  # chews, flicks an ear
    assert min(span("listening", "left")) > 0.8 and min(span("listening", "lid")) < 0.1  # ears up, eyes open
    assert len({round(m, 1) for m in span("talking", "mouth", 5)}) > 5  # the mouth keeps moving
    assert min(span("thinking", "think")) == 1 and max(span("idle", "think")) == 0


def test_pet_keeps_the_same_dots_and_moves_smoothly():
    from gm import pet
    held, last = None, None
    for i in range(45 * 30):
        t = i / 30
        mood = ("idle", "listening", "thinking", "talking")[int(t / 9) % 4] if t < 36 else "idle"
        held = pet.ease(held, pet.pose(t, mood))
        now = pet.dots(t, held=held)
        if last:
            assert len(now) == len(last)
            settling = t < 36.5 and t % 9 < 0.3  # an ear may spring when the mood changes
            step = max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(now, last))
            assert step < (2.5 if settling else 0.8)
        last = now
        assert all(0 <= d[2] < 1 and len(d[3]) == 7 for d in now)
    assert len(now) < 1000  # each one is a canvas item


def test_pet_names_sessions_that_share_a_title():
    from gm import pet
    row = lambda i, title, status, parent=None: {"id": i, "title": title, "status": status, "parent": parent}
    names = pet.names([{"name": "reef", "sessions": [row(1, "New session", "waiting"), row(2, "New session", "done"),
                                                     row(3, "Boats", "done"), row(4, "Part", "done", 3)]},
                       {"name": "cave", "sessions": [row(5, "New session", "done")]}])
    assert names == {1: ("New session in reef", "waiting"), 2: ("New session in reef, number 2", "done"),
                     3: ("Boats", "done"), 5: ("New session in cave", "done")}


def test_overlay_reuses_the_yaks_dots():
    import queue
    from gm import overlay, pet

    class Canvas:
        def __init__(self):
            self.made, self.touched, self.tags = 0, 0, []

        def make(self, *a, **k):
            self.made += 1
            self.tags.append(k.get("tags"))
            return self.made
        create_oval = create_text = create_polygon = create_rectangle = make
        coords = itemconfig = lambda self, *a, **k: setattr(self, "touched", self.touched + 1)
        bbox = lambda self, *a: (0, 0, 10, 10)
        tag_lower = lambda self, *a: None

        def delete(self, tag):
            self.tags = [t for t in self.tags if t != tag]

    o = overlay.Overlay.__new__(overlay.Overlay)
    o.events, o.rows, o.w, o.h = queue.Queue(), [("Reef", "working")], 1920, 1080
    o.canvas, o.talk_until, o.read_at = Canvas(), 0, 1e12
    o.pose, o.shown, o.said = None, [], None
    o.state = {"listening": False, "heard": "", "reply": "", "until": 0}
    o.root = type("Root", (), {"after": lambda *a: None, "winfo_pointerxy": lambda self: (0, 0)})()
    o.draw()
    dots = len(pet.dots(0))
    assert o.canvas.tags.count(None) == dots and not o.canvas.tags.count("bubble")
    o.post(reply="Reef is done.")
    o.draw()
    assert o.canvas.tags.count(None) == dots and o.canvas.tags.count("bubble") == 4
    o.draw()
    assert o.canvas.tags.count("bubble") == 4 and o.canvas.tags.count("agent") == 3


def test_talk_button_counts_as_holding_the_key():
    clicked = threading.Event()
    down = voice.with_button(clicked, down=lambda combo: False, bound=lambda: {"talk": "t", "stop": "s"})
    assert not down("t")
    clicked.set()
    assert down("t") and not down("s")


def test_app_window_opens_the_local_page(app, tmp_path, monkeypatch):
    import sys, types
    from gm import desktop
    opened = []
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(
        create_window=lambda title, url, **k: opened.append((title, url)), start=lambda: None))
    assert desktop.serve(tmp_path / "game") == 0
    assert opened[0][0] == "Yak" and opened[0][1].startswith("http://127.0.0.1:")
