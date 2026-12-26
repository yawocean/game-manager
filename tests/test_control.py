import json, time

import pytest

from gm import control, speech, voice


class Desktop:
    def __init__(self):
        self.done, self.corner = [], False

    def click(self, x, y, button, double):
        self.done.append(("click", x, y))

    def type(self, text):
        self.done.append(("type", text))

    def key(self, combo):
        self.done.append(("key", combo))

    def scroll(self, dy):
        self.done.append(("scroll", dy))

    def at_corner(self):
        return self.corner

    def screenshot(self):
        return "aaaa", 2.0


def reply(**k):
    return lambda content, on_text: json.dumps(k)


def test_instant_requests_skip_the_model():
    assert control.instant("Type Hello There.") == [{"type": "type", "text": "Hello There."}]
    assert control.instant("press control s.") == [{"type": "key", "keys": "control s"}]
    assert control.codes("control s") == control.codes("ctrl+s")
    assert control.instant("press on with the plan") is None
    assert control.instant("what time is it") is None


def test_actions_are_scaled_to_the_screen_and_looked_at_once():
    d, drawn = Desktop(), []
    c = control.Controller(d, reply(say="ok", actions=[{"type": "click", "x": 10, "y": 20},
                                    {"type": "draw", "shape": "circle", "x": 5, "y": 5}], done=True),
                           lambda **k: drawn.append(k["draw"]) if "draw" in k else None)
    assert c.run("click it") == "ok"
    assert d.done == [("click", 20.0, 40.0)] and drawn[0]["x"] == 10.0


@pytest.mark.parametrize("bad", [{"type": "run", "cmd": "x"}, {"type": "key", "keys": "banana"},
                                 {"type": "draw", "shape": "blob"}])
def test_one_bad_action_runs_nothing(bad):
    d = Desktop()
    c = control.Controller(d, reply(actions=[{"type": "type", "text": "a"}, bad]))
    with pytest.raises(ValueError):
        c.run("go")
    assert d.done == []


def test_stop_key_and_corner_end_it():
    d = Desktop()
    c = control.Controller(d, None)
    c.ask = lambda content, on_text: c.stopped.set() or json.dumps({"actions": [{"type": "type", "text": "a"}]})
    assert c.run("go") == "Stopped." and d.done == []
    d.corner = True
    c.ask = reply(actions=[{"type": "type", "text": "a"}])
    assert c.run("go") == "Stopped." and d.done == []


def test_assistant_routes_screen_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path))
    from gm import setup, ui
    setup.init(tmp_path / "game")
    d, said = Desktop(), []
    controller = control.Controller(d, reply(say="Opened.", actions=[{"type": "key", "keys": "win"}]))
    helper = voice.Assistant(ui.App(tmp_path / "game"), said.append, ask=lambda t, f: "SCREEN:",
                             controller=controller)
    helper.hear("press enter")
    helper.hear("open the browser")
    helper.hear("make that bigger")  # the model asks for the screen
    assert d.done == [("key", "enter"), ("key", "win"), ("key", "win")] and said == ["Opened.", "Opened."]


def test_voice_choice_and_hush(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_HOME", str(tmp_path))
    with pytest.raises(ValueError):
        speech.use("en_US-nobody")
    speech.use("en_GB-alan-medium", download=lambda name: None)
    assert speech.chosen() == "en_GB-alan-medium"
    written = []

    class Voice:
        def synthesize(self, text, syn_config=None):  # passed when piper is installed
            yield type("C", (), {"sample_rate": 22050, "audio_int16_bytes": text.encode()})()
    out = lambda rate: type("S", (), {"start": lambda self: None, "write": lambda self, b: written.append(b)})()
    s = speech.PiperSpeaker("x", voice=Voice(), output=out)
    s.say("one")
    time.sleep(0.2)
    s.hush()
    s.lines.put((s.turn - 1, "old"))
    s.say("two")
    time.sleep(0.2)
    assert [b for b in written if b.strip(bytes(1))] == [b"one", b"two"]
    assert len(written) == 4 and not written[1].strip(bytes(1))  # a pause follows each line


def test_yak_points_with_its_own_cursor():
    from gm import cursors
    d, shown = Desktop(), []
    c = control.Controller(d, reply(actions=[{"type": "click", "x": 4, "y": 6}]), lambda **k: shown.append(k))
    c.run("click it")
    assert shown == [{"point": (8.0, 12.0)}]
    flight = cursors.Flight(0, 0)
    flight.to(100, 50, 10.0)
    assert flight.at(11.0) == (100, 50)
    image, tip = cursors.picture("Reef · working", cursors.YAK, 1.0)
    assert image.mode == "RGBa" and 0 < tip < image.width


def test_buttons_are_pressed_without_the_pointer():
    import contextlib
    pressed = []

    def screen(kind, **patterns):
        control_ = type("C", (), {"ControlTypeName": kind, "SetFocus": lambda self: pressed.append("focus") or True})()
        for name, value in patterns.items():
            setattr(control_, name, lambda v=value: v)
        return type("A", (), {"UIAutomationInitializerInThread": lambda self: contextlib.nullcontext(),
                              "ControlFromPoint": lambda self, x, y: control_})()
    button = type("P", (), {"Invoke": lambda self: pressed.append("invoke")})()
    assert control.quiet_click(1, 2, screen("ButtonControl", GetInvokePattern=button))
    assert control.quiet_click(1, 2, screen("EditControl"))
    assert not control.quiet_click(1, 2, screen("PaneControl"))  # nothing to press: ordinary click
    assert pressed == ["invoke", "focus"]


def test_clicks_are_posted_to_the_window_and_the_pointer_is_left_alone():
    sent = []

    class Api:
        kind = "Button"
        at = lambda self, x, y: 7
        class_name = lambda self, w: self.kind
        local = lambda self, w, x, y: (x - 10, y - 10)
        post = lambda self, w, m, s, where: sent.append((m, where))
    assert control.post_click(30, 40, "right", api=Api())
    assert [m for m, _ in sent] == [0x200, 0x204, 0x205] and sent[0][1] == (30 << 16) | 20
    Api.kind = "Chrome_WidgetWin_1"
    assert not control.post_click(30, 40, api=Api())


def test_open_and_click_by_name_need_no_model():
    assert control.instant("open notepad")[2] == {"type": "type", "text": "notepad"}
    assert control.instant("open the browser") is None
    assert control.named("click Save.") == "Save"
    assert control.named("click the big red one in the corner") is None


@pytest.mark.parametrize("face", ["SFMono-Regular.otf", "SF-Mono-Regular.otf"])  # the second is Apple's name
def test_sf_mono_is_unpacked_from_nested_archives(tmp_path, monkeypatch, face):
    from pathlib import Path
    from gm import fonts
    monkeypatch.setenv("GM_HOME", str(tmp_path))
    monkeypatch.setattr(fonts, "seven_zip", lambda: "7z")
    monkeypatch.setattr(fonts, "install_for_user", lambda folder: None)  # never the real user's fonts
    layers = {"SF-Mono.dmg": "SF Mono.pkg", "SF Mono.pkg": "Payload~", "Payload~": face}

    def run(argv, **_):
        out = Path(argv[3][2:])
        out.mkdir(parents=True, exist_ok=True)
        (out / layers[Path(argv[4]).name]).write_bytes(b"font")
    folder = fonts.fetch(download=lambda url, to: Path(to).write_bytes(b"dmg"), run=run)
    assert (folder / "sfmono.otf").read_bytes() == b"font"
