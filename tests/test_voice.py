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


def test_pet_speaks_on_changes():
    from gm import pet
    assert pet.news({}, {"Reef": "done"}) == []  # nothing on first look
    assert pet.news({"Reef": "working"}, {"Reef": "done"}) [0].startswith("Reef is done.")
    assert pet.news({"Reef": "working"}, {"Reef": "waiting"}) [0].startswith("Reef needs your OK.")
    assert pet.news({"Reef": "working"}, {"Reef": "error"}) [0].startswith("Reef hit a snag.")
    assert pet.news({"Reef": "waiting"}, {"Reef": "waiting"}) == []
    both = pet.news({"A": "working", "B": "working"}, {"A": "done", "B": "waiting"})
    assert [line[0] for line in both] == ["B", "A"]  # what needs the owner comes first


def test_pet_names_sessions_that_share_a_title():
    from gm import pet
    row = lambda i, title, status, parent=None: {"id": i, "title": title, "status": status, "parent": parent}
    names = pet.names([{"name": "reef", "sessions": [row(1, "New session", "waiting"), row(2, "New session", "done"),
                                                     row(3, "Boats", "done"), row(4, "Part", "done", 3)]},
                       {"name": "cave", "sessions": [row(5, "New session", "done")]}])
    assert names == {1: ("New session in reef", "waiting"), 2: ("New session in reef, number 2", "done"),
                     3: ("Boats", "done"), 5: ("New session in cave", "done")}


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
