"""The yak: both copies of its rig agree, it moves smoothly, and the overlay shows it."""
import json, queue, shutil, subprocess

import pytest

from gm import bubble, overlay, pet
from gm.config import TOOL_ROOT

STATES = "idle walk talk listen think work happy ask snag sleep".split()


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_app_and_the_overlay_move_the_same_yak():
    script = """const fs = require('fs'); eval(fs.readFileSync('gm/web/yak.js', 'utf8').split('// The yak in the app')[0]);
    const y = new Yak(JSON.parse(fs.readFileSync('gm/web/yak.json')), 5), out = [];
    for (const s of %s) { y.set(s); for (let i = 0; i < (s === 'idle' ? 600 : 60); i++) y.step(1 / 30); out.push(y.pose()); }
    console.log(JSON.stringify(out));""" % json.dumps(STATES)
    theirs = json.loads(subprocess.run(["node", "-e", script], cwd=TOOL_ROOT, capture_output=True, text=True, check=True).stdout)
    mine, yak = [], pet.Yak(5)
    for state in STATES:
        yak.set(state)
        for _ in range(600 if state == "idle" else 60):  # long enough at rest to show some habits
            yak.step(1 / 30)
        mine.append(yak.pose())
    for a, b in zip(mine, theirs):
        assert [layer[0] for layer in a] == [layer[0] for layer in b]
        for (_, m, o), (_, n, p) in zip(a, b):
            assert [*m, o] == pytest.approx([*n, p], abs=1e-6)


def corners(yak):
    """Where each layer's corners land, in drawing units."""
    out = {}
    for name, m, seen in yak.pose():
        if seen < .1:
            continue  # a sleeper's z starts again from below once it has faded out
        _, _, w, h, x, y = (v / pet.ART["k"] for v in pet.ART["parts"][name])
        out[name] = [(m[0] * px + m[2] * py + m[4], m[1] * px + m[3] * py + m[5]) for px in (x, x + w) for py in (y, y + h)]
    return out


def test_every_mood_moves_and_none_of_them_jumps():
    yak, seen = pet.Yak(3), {}
    yak.next = 1e9  # no habits: this one is about the moods
    last = None
    for state in STATES * 2:
        yak.set(state)
        for i in range(75):
            yak.step(1 / 30)
            now = corners(yak)
            for name in now.keys() & (last or {}).keys() - {"eyeL", "eyeR", "mouth"}:  # blinks and words are quick
                step = max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(now[name], last[name]))
                assert step < 100, (state, name, step)  # 13 of the overlay's pixels, in the quickest hop
            last = now
        seen[state] = {k: round(v, 1) for k, v in yak.x.items()}
    assert seen["happy"]["happy"] == 1 and seen["sleep"]["shut"] == 1 and seen["walk"]["gait"] > 0.9
    assert seen["snag"]["headY"] > 15 and seen["listen"]["headY"] < -8


def test_fur_keeps_moving_while_it_rests():
    yak, turns = pet.Yak(3), {}
    yak.next = 1e9
    for _ in range(300):
        yak.step(1 / 30)
        for name, m, _ in yak.pose():
            turns.setdefault(name, []).append(m[1])
    for name in ("tail", "tuft2", "tuft3", "tuftB2", "hairTop", "ear"):
        assert max(turns[name]) - min(turns[name]) > 0.04, name  # radians, more than 2 degrees


def test_feelings_follow_the_news():
    assert pet.feeling({"A": "working"}, {"A": "waiting"}) == "ask"
    assert pet.feeling({"A": "working"}, {"A": "error"}) == "snag"
    assert pet.feeling({"A": "working"}, {"A": "done"}) == "happy"
    assert pet.feeling({}, {"A": "done"}) is None and pet.feeling({"A": "done"}, {"A": "done"}) is None


def test_words_wrap_inside_the_bubble():
    pytest.importorskip("PIL")
    face = bubble.font(15)
    lines = bubble.wrap("a short one and C:/a/very/long/path/" + "x" * 200 + " after", face, 200)
    assert all(face.getlength(line) <= 200 for line in lines) and "".join(lines).count("x") == 200
    assert bubble.tail("word " * 100).startswith("… word") and bubble.tail("hi") == "hi"
    small, big = bubble.draw("reply", "Hi."), bubble.draw("reply", "Reef is done. " * 8, "how is it going")
    assert small.mode == "RGBa" and big.height > small.height and small.getpixel((0, 0)) == (0, 0, 0, 0)


class Window:
    picture = None

    def show(self, picture, x, y, opacity=1.0):
        self.picture, self.place, self.opacity = picture, (x, y), opacity

    def hide(self):
        self.picture = None


@pytest.fixture
def screen(monkeypatch):
    """The overlay's own loop at 1080p, with stand-in windows and a clock that ticks per frame."""
    pytest.importorskip("PIL")
    clock = [1000.0]
    monkeypatch.setattr(overlay.time, "time", lambda: clock[0])
    o = overlay.Overlay.__new__(overlay.Overlay)

    class Canvas:
        tags = []

        def make(self, *a, **k):
            self.tags = self.tags + [k["tags"]]
            return len(self.tags)
        create_text = create_polygon = create_rectangle = make
        bbox = lambda self, *a: (0, 0, 10, 10)
        tag_lower = lambda self, *a: None
        delete = lambda self, tag: setattr(self, "tags", [t for t in self.tags if t != tag])

    o.events, o.rows, o.w, o.h, o.app = queue.Queue(), [], 1920, 1080, None
    o.canvas, o.talk_until, o.read_at = Canvas(), 0, 1e12
    o.state, o.mouse = {"listening": False, "heard": "", "reply": "", "until": 0}, (0, 0)
    o.root = type("Root", (), {"after": lambda *a: None, "winfo_pointerxy": lambda self: o.mouse})()
    o.meet(Window(), Window(), (0, 0, 1920, 1032))

    def run(seconds):
        for _ in range(round(seconds * 30)):
            clock[0] += 1 / 30
            o.draw()
    o.run_for = run
    return o


def test_overlay_yak_is_small_and_stands_on_the_taskbar(screen):
    screen.run_for(1)
    left, top, right, bottom = screen.pet_window.picture.convert("RGBA").getbbox()
    x, y = screen.pet_window.place
    assert 170 < right - left < 225 and x + right <= 1920 and 1015 < y + bottom <= 1032
    assert screen.bubble_window.picture is None
    screen.mouse = (x + 100, y + 150)
    pressed = [True]
    screen.button_down = lambda: pressed[0]
    screen.run_for(0.2)
    screen.mouse = (x - 300, y - 250)  # picked up and carried
    screen.run_for(0.2)
    pressed[0] = False
    screen.run_for(0.2)
    assert screen.pet_window.place == (x - 400, y - 400) and screen.pet_window.opacity == 1
    screen.run_for(60)
    assert screen.pet_window.place == (x - 400, y - 400)  # stays where you put it


def test_it_turns_through_real_views_and_never_flips():
    yak, seen = pet.Yak(3), []
    yak.next = 1e9
    yak.yaw -= 360  # the long way round
    for _ in range(90):
        yak.step(1 / 30)
        seen.append(yak.seen()[:2])
    order = [v for i, v in enumerate(seen) if not i or v != seen[i - 1]]
    assert [name for name, _ in order] == list("HSQBQSHFH")
    for turn in (-1, 1):
        yak.dir = turn
        for _ in range(45):
            yak.step(1 / 30)
            seen.append(yak.seen()[:2])
    for (name, side), (then, other) in zip(seen, seen[1:]):
        assert name != then or side == other  # the same drawing never swaps sides on the spot


def test_poses_for_sleep_work_and_sitting():
    yak = pet.Yak(3)
    yak.next = 1e9
    for state, shape, seconds in (("work", "W", 2), ("sleep", "L", 2), ("idle", "", 2), ("idle", "T", 16), ("talk", "", 3)):
        yak.set(state)
        for _ in range(seconds * 30):
            yak.step(1 / 30)
        assert yak.shape == shape and yak.fold == 0, state
    assert abs(yak.yaw - 45) < 3


def test_overlay_yak_strolls_in_its_part_of_the_screen(screen):
    where, faces = [], set()
    for _ in range(150):
        screen.run_for(1)
        screen.busy_at = overlay.time.time()  # not long enough to doze off
        where.append(screen.pet_window.place[0] + screen.painter.size[0] / 2)
        faces.add(screen.yak.seen()[:2])
    assert min(where) > 1920 * 0.6 and max(where) - min(where) > 200
    assert {("S", 1), ("S", -1)} <= faces  # there and back, side on
    assert screen.yak.dir == -1 or screen.stroll_to is not None


def test_overlay_moods_and_bubble(screen):
    screen.rows = [("Reef", "working")]
    screen.run_for(0.2)
    assert screen.yak.state == "work" and screen.cursors["agent 0"][0].picture is not None
    screen.post(listening=True)
    screen.run_for(0.5)
    assert screen.yak.state == "listen" and screen.words[0] == "listening" and screen.cursors["yak"][0].picture is not None
    before = screen.cursors["yak"][0].place
    screen.mouse = (300, 300)
    screen.run_for(0.2)
    assert screen.cursors["yak"][0].place == before  # it never follows your pointer
    screen.post(listening=False, heard="how is it going")
    screen.run_for(0.2)
    assert screen.yak.state == "think" and screen.words[0] == "thinking"
    screen.post(reply="Reef is done.")
    screen.run_for(0.5)
    assert screen.yak.state == "talk" and screen.bubble_window.opacity > 0.9
    x, y = screen.bubble_window.place
    assert x + screen.bubble_window.picture.width <= 1920 + bubble.PAD and y + screen.bubble_window.picture.height < 850
    screen.run_for(12)
    assert screen.bubble_window.picture is None
    screen.rows = []
    screen.busy_at -= 240
    screen.run_for(0.1)
    assert screen.yak.state == "sleep"


def test_it_has_habits_and_never_repeats_itself():
    yak, habits, winks = pet.Yak(3), set(), 0
    for _ in range(30 * 400):
        yak.step(1 / 30)
        habits.add(yak.habit)
        winks = max(winks, yak.x["wink"])
    assert habits >= {"shake", "stretch", "peer", "nod", "wink", "stomp"} and winks > 0.9
    for status, fact in (("waiting", "Reef needs your OK."), ("error", "Reef hit a snag."), ("done", "Reef is done.")):
        lines = [pet.news({"Reef": "working"}, {"Reef": status})[0] for _ in range(4)]
        assert len(set(lines)) == 4 and all(line.startswith(fact) and len(line) < 90 for line in lines)
